## What and why

## Checklist
- [ ] `python -m unittest` passes, with a test for the behaviour I changed
- [ ] Standard library only (or I explain the new dependency)
- [ ] Anything that leaves the machine goes through `ctx.propose(...)`; any `local_actions` entry touches only the local database
- [ ] No secrets, personal ids, real URLs or absolute home paths
- [ ] Docs and CHANGELOG updated if behaviour changed
