# UA Analytics downloads

One folder per month-end, named for the month, for example `2026-10/`. Each folder holds that month's UA Analytics
downloads exactly as they were downloaded: do not rename, open and re-save, or edit them.

finrep tells the files apart by their columns, not their names, and reads the newest folder for the detail and every
folder's account balances for the monthly reconciliation. The report month in `finrep.toml` (`as_of`) must match the
newest folder's balances file.
