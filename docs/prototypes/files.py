"""Prototype of the file rules in SECURITY.md section 7."""
import os, stat, tempfile
def read(root, name, limit=100):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        *folders, last = name.split('/')
        if any(p in ('', '.', '..') for p in [*folders, last]): return 'refused: path'
        for f in folders:
            nxt = os.open(f, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd); os.close(fd); fd = nxt
        x = os.open(last, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
        try:
            s = os.fstat(x)
            if not stat.S_ISREG(s.st_mode): return 'refused: not an ordinary file'
            if s.st_nlink != 1: return 'refused: hard link'
            data = os.read(x, limit + 1); return 'refused: too large' if len(data) > limit else f'read {len(data)} bytes'
        finally: os.close(x)
    except OSError as e: return f'refused: {e.strerror}'
    finally: os.close(fd)
if __name__ == '__main__':
    out, d = tempfile.mkdtemp(), tempfile.mkdtemp(); os.mkdir(d + '/logs')
    open(out + '/secret.log', 'w').write('s'); open(d + '/logs/ok.log', 'w').write('fine'); open(d + '/logs/big.log', 'w').write('x' * 200)
    os.link(out + '/secret.log', d + '/logs/hard.log'); os.symlink(out + '/secret.log', d + '/logs/link.log'); os.symlink(out, d + '/linkdir'); os.mkfifo(d + '/logs/pipe.log')
    for n in ('logs/ok.log', 'logs/big.log', 'logs/hard.log', 'logs/link.log', 'linkdir/secret.log', 'logs/pipe.log', 'logs/../logs/ok.log', '/etc/passwd', 'logs'): print(n.ljust(22), read(d, n))
