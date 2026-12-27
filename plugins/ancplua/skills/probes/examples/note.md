On build-7 the job stayed green although a step had failed: `tail` hides how the command in front of it ended.

```
$ (exit 3); echo "alone: $?"
alone: 3
$ (exit 3) | tail -1; echo "in front of tail: $?"
in front of tail: 0
$ set -o pipefail; (exit 3) | tail -1; echo "with pipefail: $?"
with pipefail: 3
```
