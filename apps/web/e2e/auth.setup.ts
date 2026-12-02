import { expect, test as setup } from "@playwright/test";

import { AUTH_FILE, createWorkspace, registerAndVerify, signIn, uniqueEmail } from "./support";

/** Creates one verified user with a workspace and saves its session for the UI smoke tests. */
setup("create a signed-in session", async ({ page }) => {
  const email = uniqueEmail("shared");
  await registerAndVerify(page, email);
  await signIn(page, email);
  // New users have no workspace yet: they are sent to the workspace picker.
  await expect(page).toHaveURL(/\/workspaces$/);
  await createWorkspace(page, `E2E Shared ${Date.now()}`);
  await page.context().storageState({ path: AUTH_FILE });
});
