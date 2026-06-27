import subprocess
import time
import sys
import os

def run_monitor(max_iterations=None):
    script_path = os.path.join(os.path.dirname(__file__), "kill_high_cpu.py")
    print(f"🚀 Starting Process Guardian monitor loop on script: {script_path}")
    iteration = 0
    while True:
        iteration += 1
        print(f"\n--- Iteration {iteration} ---")
        try:
            # Run the kill_high_cpu.py script
            result = subprocess.run(
                ["python3", script_path],
                capture_output=True,
                text=True
            )
            
            # Print standard output and error
            if result.stdout:
                print(result.stdout.strip())
            if result.stderr:
                print(result.stderr.strip(), file=sys.stderr)
                
            ret_code = result.returncode
            print(f"Info: kill_high_cpu.py returned status code {ret_code}")
            
            if ret_code == 2:
                print("🚨 [CRITICAL_CIRCUIT_BREAKER_TRIGGERED] Risk circuit breaker triggered (exit code 2)!")
                print("🚨 IMMEDIATELY STOPPING ALL ACTIONS as per safety protocol.")
                sys.exit(2)
            elif ret_code != 0:
                print(f"Warning: Non-zero exit code {ret_code} from script. Continuing...")
                
        except Exception as e:
            print(f"Error executing script: {e}")
            
        if max_iterations and iteration >= max_iterations:
            print(f"Reached max iterations ({max_iterations}). Loop completed successfully.")
            break
            
        time.sleep(5)

if __name__ == "__main__":
    # If a command line argument is provided, use it as max_iterations
    max_iters = None
    if len(sys.argv) > 1:
        try:
            max_iters = int(sys.argv[1])
        except ValueError:
            pass
    run_monitor(max_iters)
