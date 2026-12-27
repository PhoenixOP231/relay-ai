"""Read bounded text only. No embedded scripts, files or hyperlinks are opened."""

import io
import sys

if sys.platform == "linux":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (6, 6))

from pypdf import PdfReader

pdf = PdfReader(io.BytesIO(sys.stdin.buffer.read(2 * 1024**2)))
left = 160000
for page in pdf.pages[:60]:
    text = page.extract_text()[:left]
    sys.stdout.buffer.write(text.encode("utf8", errors="replace") + b"\n")
    left -= len(text)
    if left <= 0:
        break
