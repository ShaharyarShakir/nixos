"""Long-running commands (downloads, disk creation) shown as progress bars inside the TUI."""
import asyncio, codecs, os, re, signal

from textual.containers import Horizontal
from textual.widgets import Label, ProgressBar

PERCENT = re.compile(r"(\d+(?:\.\d+)?)(?:/100)?%")  # curl "45.2%", qemu-img "(45.20/100%)"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def parse_output(line: str) -> tuple[float | None, str]:
    """A line of output is either progress (percent, "") or a message (None, text)."""
    line = ANSI.sub("", line).strip()
    found = PERCENT.findall(line)
    if found and (line.startswith(("#", "=", "-=", "O=")) or line.endswith("%") or "/100%" in line):
        return min(float(found[-1]), 100.0), ""
    # curl draws a spinner of these while it does not know the size yet
    return None, "" if set(line) <= set("#=-O ") else line


class Job(Horizontal):
    """One running command and its progress bar."""

    def __init__(self, key: str, title: str):
        super().__init__(classes="job")
        self.key, self.title, self.proc, self.cancelled = key, title, None, False

    def compose(self):
        yield Label(self.title, markup=False)
        yield ProgressBar(total=100, show_eta=True)

    async def run(self, cmd: list[str], cwd, stdin: str, log) -> int:
        """Run cmd, feeding progress to the bar and messages to log(). Returns the exit code."""
        self.proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=cwd, start_new_session=True, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        if self.cancelled:  # cancelled while the process was starting
            self.stop()
        self.proc.stdin.write(stdin.encode())
        self.proc.stdin.close()
        decoder, pending = codecs.getincrementaldecoder("utf-8")("replace"), ""
        while chunk := await self.proc.stdout.read(4096):
            *lines, pending = re.split(r"[\r\n]", pending + decoder.decode(chunk))
            for line in lines:
                self.show(line, log)
        self.show(pending, log)
        return await self.proc.wait()

    def show(self, line: str, log) -> None:
        percent, message = parse_output(line)
        if percent is not None:
            self.query_one(ProgressBar).update(progress=percent)
        elif message:
            log(message)

    def stop(self) -> None:
        """Interrupt the whole process group, so curl stops too and cleanup code runs."""
        self.cancelled = True
        if not self.proc or self.proc.returncode is not None:
            return
        self._signal(signal.SIGINT)
        asyncio.get_running_loop().call_later(5, self._signal, signal.SIGKILL)

    def _signal(self, sig) -> None:
        if self.proc.returncode is None:
            try:
                os.killpg(self.proc.pid, sig)
            except ProcessLookupError:
                pass
