"""
Terminal buyruqlarini bajarish.
"""
import subprocess


def run_terminal_command(command: str, timeout: int = 60, cwd: str | None = None) -> str:
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = f"$ {command}\n"
        if result.stdout:
            output += result.stdout
        if result.stderr:
            output += f"\n[stderr]\n{result.stderr}"
        output += f"\n[exit code: {result.returncode}]"
        return output[:6000]
    except subprocess.TimeoutExpired:
        return f"Xato: buyruq {timeout} soniyada tugamadi (timeout)."
    except Exception as e:
        return f"Xato: {e}"
