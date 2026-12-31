# Generate and review a timetable

![Department coordinator schedule workbench](generated/roles/role-dept-coordinator.png)

Use a coordinator or administrator account with permission for the selected department. Complete [institution setup](user-guide.md) first. Agree on a cutoff for changes with the department head.

## Prepare teaching demand

1. In **Configure**, match each section to its subjects, assigned faculty and required weekly teaching hours. Check practical session lengths separately from lecture hours.
2. If using **Import**, select the intended institution and workbook. Review rejected rows and resolve duplicate codes or locked records with their owners. Reopen the affected records after import.
3. In **Constraints**, separate mandatory limits from preferences. A preference for early lectures cannot create an available instructor.
4. Record the current active version and the academic scope. Keep them for comparison.

## Run and inspect

1. Open **AI Scheduler**. Review the selected scope and generation settings. Start one run and keep its identifier.
2. Follow progress. If the screen stops updating, [check the existing job](runbooks.md#stuck-generation) before submitting another.
3. Open **Schedule** and select the resulting version. Compare required and assigned hours for each section, including missing activities. Check room assignments and simultaneous classes for shared staff.
4. Use **Analytics** to compare workloads and utilization. Investigate an empty section even when the conflict count is zero.

## Correct or release

For a clash, identify both entries and the shared resource. Check the calendar and locked activities before moving one. Recheck the entire affected version after a change. Regenerate if the underlying calendar or source records changed.

Send the version identifier, unresolved items and coverage review to an authorized publisher. Only request publication of a complete version. Reopen the active timetable and confirm the version and a sample class from each affected department before distributing exports. If publication fails, preserve the rejection and follow the [publication checks](scheduling-engine.md#publication).
