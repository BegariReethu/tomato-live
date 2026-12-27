
import os
import sys
import time
import signal
import subprocess


processes = []
stopping = False


def stop_services(signum=None, frame=None):
    global stopping
    stopping = True


signal.signal(signal.SIGTERM, stop_services)
signal.signal(signal.SIGINT, stop_services)


def main():
    port = os.getenv("PORT", "8000")

    worker_command = [
        sys.executable, "-m", "celery",
        "-A", "app.celery_worker.celery_app",
        "worker",
        "--loglevel=info",
        "--pool=solo",
        "--without-gossip",
        "--without-mingle",
        "--without-heartbeat",
    ]

    api_command = [
        sys.executable, "-m", "uvicorn",
        "app.main:app",
        "--host", "0.0.0.0",
        "--port", port,
    ]

    try:
        print("Starting Celery worker...", flush=True)
        worker = subprocess.Popen(worker_command)
        processes.append(worker)

        print("Starting FastAPI...", flush=True)
        api = subprocess.Popen(api_command)
        processes.append(api)

        while not stopping:
            for process in processes:
                if process.poll() is not None:
                    raise RuntimeError(
                        f"A service exited with code {process.returncode}"
                    )
            time.sleep(1)

    except Exception as error:
        print(f"Service supervisor error: {error}", flush=True)

    finally:
        print("Stopping services...", flush=True)

        for process in processes:
            if process.poll() is None:
                process.terminate()

        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()

        print("All services stopped.", flush=True)


if __name__ == "__main__":
    main()
