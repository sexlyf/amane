/** Stable reset identity for the actor editor draft. */
export function actorEditDialogFormKey(actorId: number, opened: boolean): string {
  return `${actorId}:${opened ? "open" : "closed"}`;
}
