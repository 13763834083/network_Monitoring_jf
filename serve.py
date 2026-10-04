import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'settings')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(BASE_DIR, 'waitress.pid')


def write_pid():
    try:
        with open(PID_FILE, 'w') as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


if __name__ == '__main__':
    write_pid()
    from waitress import serve
    from wsgi import application
    serve(application, host='0.0.0.0', port=9999, threads=8)
