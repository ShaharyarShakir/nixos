package anime

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

type tokenCipher struct {
	key []byte
}

// newTokenCipher uses an explicit 32-byte key when supplied. Otherwise it
// loads a 0600 key file, creating one on first use.
func newTokenCipher(configured []byte, keyPath string) (*tokenCipher, error) {
	if len(configured) == 32 {
		return &tokenCipher{key: append([]byte(nil), configured...)}, nil
	}

	if err := os.MkdirAll(filepath.Dir(keyPath), 0o700); err != nil {
		return nil, fmt.Errorf("create token key directory: %w", err)
	}
	file, err := os.OpenFile(keyPath, os.O_RDWR|os.O_CREATE|os.O_EXCL, 0o600)
	if err == nil {
		key := make([]byte, 32)
		if _, err := io.ReadFull(rand.Reader, key); err != nil {
			_ = file.Close()
			return nil, fmt.Errorf("generate token key: %w", err)
		}
		if _, err := file.Write(key); err != nil {
			_ = file.Close()
			return nil, fmt.Errorf("write token key: %w", err)
		}
		if err := file.Close(); err != nil {
			return nil, fmt.Errorf("close token key: %w", err)
		}
		return &tokenCipher{key: key}, nil
	}
	if !errors.Is(err, os.ErrExist) {
		return nil, fmt.Errorf("open token key: %w", err)
	}

	key, err := os.ReadFile(keyPath)
	if err != nil {
		return nil, fmt.Errorf("read token key: %w", err)
	}
	if len(key) != 32 {
		return nil, fmt.Errorf("token key file %s must contain exactly 32 bytes", keyPath)
	}
	if err := os.Chmod(keyPath, 0o600); err != nil {
		return nil, fmt.Errorf("protect token key: %w", err)
	}
	return &tokenCipher{key: key}, nil
}

func (c *tokenCipher) encrypt(plaintext []byte) ([]byte, error) {
	block, err := aes.NewCipher(c.key)
	if err != nil {
		return nil, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err := io.ReadFull(rand.Reader, nonce); err != nil {
		return nil, err
	}
	return gcm.Seal(nonce, nonce, plaintext, nil), nil
}

func (c *tokenCipher) decrypt(blob []byte) ([]byte, error) {
	block, err := aes.NewCipher(c.key)
	if err != nil {
		return nil, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	if len(blob) < gcm.NonceSize() {
		return nil, fmt.Errorf("encrypted token is malformed")
	}
	nonce, ciphertext := blob[:gcm.NonceSize()], blob[gcm.NonceSize():]
	return gcm.Open(nil, nonce, ciphertext, nil)
}
