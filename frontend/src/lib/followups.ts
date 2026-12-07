export function validateFollowUp(emailId: string, title: string, localDue: string): string | null {
  if (!emailId) return "Choose the email this follow-up belongs to.";
  if (!title.trim()) return "Enter a title.";
  if (title.length > 300) return "The title is limited to 300 characters.";
  if (!localDue || Number.isNaN(new Date(localDue).getTime())) return "Choose a due date and time.";
  return null;
}

/** datetime-local values carry no zone; the API requires one, so send UTC. */
export const toAwareIso = (local: string): string => new Date(local).toISOString();
