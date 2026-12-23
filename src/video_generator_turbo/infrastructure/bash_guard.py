"""PreToolUse hook for Bash: blocks every command that is not one of the arguments.

Permission rules are not enough, as Claude Code runs some read-only commands (echo, cat)
without asking, and the shell holds the OAuth token.
"""

import json
import sys

# Exit code 2 blocks the call; any other failure would let it through.
BLOCK = 2


def main(allowed: list[str]) -> int:
    try:
        if json.load(sys.stdin)["tool_input"]["command"] in allowed:
            return 0
    except Exception:
        pass
    print("Only the render commands of your task can be run, exactly as written.", file=sys.stderr)
    return BLOCK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
