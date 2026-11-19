// Command server runs the localhost-only XDCC Manager and anime tracking API.
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/local/goxdcc-manager/backend/internal/anime"
	"github.com/local/goxdcc-manager/backend/internal/api"
	"github.com/local/goxdcc-manager/backend/internal/appconfig"
	"github.com/local/goxdcc-manager/backend/internal/bots"
	"github.com/local/goxdcc-manager/backend/internal/control"
	"github.com/local/goxdcc-manager/backend/internal/downloads"
	"github.com/local/goxdcc-manager/backend/internal/goxdcc"
	"github.com/local/goxdcc-manager/backend/internal/logs"
	"github.com/local/goxdcc-manager/backend/internal/service"
	"github.com/local/goxdcc-manager/backend/internal/trackers"
)

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	slog.SetDefault(logger)

	if os.Geteuid() == 0 {
		logger.Error("refusing to run the backend as root")
		os.Exit(2)
	}

	runtimeConfig, err := appconfig.Load()
	if err != nil {
		logger.Error("invalid backend configuration", "error", err)
		os.Exit(2)
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	animeStore, err := anime.Open(runtimeConfig.DBPath)
	if err != nil {
		logger.Error("could not open anime tracking database", "error", err)
		os.Exit(2)
	}
	animeService, err := anime.NewService(runtimeConfig, animeStore, logger)
	if err != nil {
		logger.Error("could not initialise anime tracking", "error", err)
		_ = animeStore.Close()
		os.Exit(2)
	}
	animeService.Start(ctx)

	configReader := goxdcc.NewConfigReader(runtimeConfig.ConfigPath)
	preferredBots := []string{}
	if initial, err := configReader.Read(context.Background()); err == nil {
		preferredBots = initial.Values.PreferedBots
	} else {
		logger.Warn("could not preload preferred bot names", "error", err)
	}

	handler := api.NewRouter(api.Dependencies{
		Config:    configReader,
		Trackers:  trackers.NewStore(runtimeConfig.TrackersDir),
		Downloads: downloads.NewScanner(runtimeConfig.DownloadsDir),
		Service:   service.NewReader(),
		Logs:      logs.NewReader(runtimeConfig.MaxJournalLines),
		Bots:      bots.NewReader(runtimeConfig.BotsPath, preferredBots),
		Control:   control.New(runtimeConfig.ControlSocket),
		Anime:     animeService,
		Runtime:   runtimeConfig,
		Logger:    logger,
	})

	server := &http.Server{
		Addr:              runtimeConfig.ListenAddress,
		Handler:           handler,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	shutdownDone := make(chan struct{})
	go func() {
		<-ctx.Done()
		logger.Info("shutdown requested")
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if err := server.Shutdown(shutdownCtx); err != nil {
			logger.Error("graceful shutdown failed", "error", err)
		}
		close(shutdownDone)
	}()

	logger.Info("starting backend",
		"addr", runtimeConfig.ListenAddress,
		"corsOrigins", runtimeConfig.CORSOrigins,
		"dbPath", runtimeConfig.DBPath,
	)
	if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		logger.Error("server failed", "error", err)
		os.Exit(1)
	}
	<-shutdownDone
	animeService.WaitForWorker()
	if err := animeStore.Close(); err != nil {
		logger.Error("database close failed", "error", err)
	}
	logger.Info("backend stopped")
}
