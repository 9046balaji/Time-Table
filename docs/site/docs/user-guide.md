# Set up an institution

Use an authorized administrator account. Have the academic calendar, department list and teaching policy approved by the institution available. For practice, use a disposable institution with fictional names.

![Sign in with your assigned institution account](generated/sign-in.png)

## Platform administrator

![Platform administrator onboarding view showing two synthetic institutions](generated/roles/role-super-admin.png)

1. Open **Onboarding** with a platform administrator session. Check the institution list before creating a record. A short name must be unique.
2. Register the name and short name. Assign the initial institution administrator through the institution admin account workflow. Keep credentials out of workbooks.
3. Switch to that institution and check its identity before entering data. Ask the administrator to sign in independently and verify the same institution.

If the institution already exists, reconcile the record with the platform owner. Creating another record splits teaching data across two accounts. For automation, use the [institution API](apis.md).

## Institution administrator

![Institution administrator academic policy approvals view](generated/roles/role-institution-admin.png)

![Second synthetic institution isolated view showing 5-day 6-period schedule](generated/roles/institution-b-onboarding.png)

1. Confirm the academic year, timezone and working days. Enter shifts, start times, breaks and period lengths. Compare the first and last teaching periods against the approved calendar.
2. In **Configure**, add departments, programmes and sections. Associate each section with its academic scope. Check the effective grid for a section in each shift.
3. Add rooms and faculty before assigning subjects. Include room capacity, laboratory type and who manages each space.
4. Open **Academic Policies**. Review the applicable policy and its scope with the authorized reviewer. Resolve pending decisions before using the rules for generation.
5. Return to onboarding and inspect readiness. Clear each blocker in its owning configuration screen. Reload to confirm that the saved values survived.

For a practice check, give one section a two-period laboratory. Confirm that the shift contains a consecutive pair outside breaks and that an eligible room and instructor share that pair. Two free periods separated by lunch may leave the laboratory impossible to place.

## Department head

![Department head analytics view](generated/roles/role-hod.png)

![Admin configuration view](generated/roles/role-admin.png)

1. Confirm your assigned department and term. Compare enrolment with the largest eligible teaching space.
2. Review teaching assignments with each coordinator. For shared instructors, compare commitments across departments with the institution administrator.
3. Ask faculty and room managers to [confirm their data](self-service.md). Resolve outstanding changes before handing the term to the [coordinator](scheduling.md).

If records disappear after switching institutions, verify the active account and department. Do not recreate them until the administrator confirms the scope.
