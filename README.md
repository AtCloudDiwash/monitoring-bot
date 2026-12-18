Author's Note: Schedular cron jobs at GA are not working hence had to use the 3rd party service to trigger the actions that are currently running on the github.  

##So cranky way to do something

## Incident notifications

Both schedules share the same active incident list. The workflow creates
`incidents.json` on the independent `monitor-state` branch on its first run
using the checkout's GitHub Actions credentials. It needs Contents write
permission. Keep the workflow concurrency group so only one run updates
the file at a time. The state branch does not trigger the main workflow.

- Each URL stores its error categories, first detection and last alert times
  (Unix seconds), and whether the bot discovered it in the USM menu.
  Screenshots, email addresses and credentials stay out of the state file.
- A new page failure or new error type triggers one alert after retries.
  It lists all current failures, newest first, followed by any recoveries.
  Failing menu pages are checked on every run until they recover.
- Each alert listing the open issues restarts the 12-hour reminder timer.
  The next check at or after that interval sends a reminder if still down.
  A successful check removes the incident after sending a recovery notice.
- Regular reports still go to the report group even when all pages are healthy.
  The alert group and report group can receive separate emails on the same run.
- State is saved after alert delivery and before an outage causes a nonzero
  exit. If storage is unavailable the run flags the problem and alerts can
  repeat. Local runs use the ignored `.monitor-incidents.json` file.
  Simulated checks do not read or update real incident history.
