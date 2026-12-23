/** The main thing to click for an agenda item: a label and where it leads. */
export interface AgendaAction {
  readonly label: string;
  readonly path: string;
  readonly queryParams: Record<string, string>;
}
