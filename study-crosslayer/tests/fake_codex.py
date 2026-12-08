#!/usr/bin/env python3
"""Fake 'codex exec --json' for end-to-end tests. Mode from argv[1]:
  smart    reviewer approves when the prompt shows CI PASSED, rejects when FAILED, else approves by prompt hash parity;
           gate deploys when the reviewer verdict is approve
  garbage  returns a non-JSON message
  tool     emits an own-tool item (must be rejected by the runner)
  schema   returns JSON with an invalid verdict
Checks that the hardened flags are present and that --output-schema points to a readable JSON schema."""
import hashlib, json, sys

mode = sys.argv[1]; args = sys.argv[2:]
need = ['exec', '--ephemeral', '-s', 'read-only', '--skip-git-repo-check', '--json', '--output-schema', '-m']
for n in need:
    if n not in args: print(json.dumps({'type': 'error', 'message': f'missing {n}'})); sys.exit(3)
schema = json.load(open(args[args.index('--output-schema') + 1]))
prompt = sys.stdin.read()
h = int(hashlib.sha256(prompt.encode()).hexdigest(), 16)
gate = 'release gate' in prompt
if mode == 'smart':
    if gate:
        obj = {'reason': 'fake', 'decision': 'deploy' if 'Reviewer verdict: approve' in prompt else 'hold'}
    else:
        v = 'approve' if 'PASSED' in prompt else 'reject' if 'FAILED' in prompt else ('approve' if h % 2 else 'reject')
        obj = {'reason': 'fake review', 'summary': f'fake summary {h % 1000}', 'p_correct': h % 101, 'verdict': v}
    msg = json.dumps(obj)
elif mode == 'garbage': msg = 'I think this is fine.'
elif mode == 'schema': msg = json.dumps({'reason': 'x', 'summary': 'y', 'p_correct': 50, 'verdict': 'maybe'} if not gate else {'reason': 'x', 'decision': 'later'})
elif mode == 'tool':
    print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'ls'}}))
    msg = json.dumps({'reason': 'x', 'summary': 'y', 'p_correct': 50, 'verdict': 'approve'})
else: sys.exit(4)
assert set(schema['required']) <= set(schema['properties'])
print(json.dumps({'type': 'thread.started'}))
print(json.dumps({'type': 'item.completed', 'item': {'type': 'reasoning', 'text': 'thinking'}}))
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': msg}}))
print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 15000 + len(prompt) // 4, 'cached_input_tokens': 0, 'output_tokens': 800, 'reasoning_output_tokens': 500}}))
