/**
 * Asks which CSV columns hold the case ID, activity and timestamp. Opens when
 * the backend could not detect them, or when the user wants other columns.
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import type { ColumnMapping, ColumnRequest, ColumnRole } from "../types/graph";
import { AlertIcon } from "./Icons";

interface Props {
  filename: string;
  /** Header, sample rows, current choice; `roles` marks what needs attention. */
  request: ColumnRequest;
  busy: boolean;
  /** Failure that has nothing to do with the columns (e.g. backend not reachable). */
  error: string | null;
  onSubmit: (columns: ColumnMapping) => void;
  onCancel: () => void;
}

const FIELDS: { role: ColumnRole; label: string; hint: string }[] = [
  { role: "case_id", label: "Case ID", hint: "Events with the same value belong to one case." },
  { role: "activity", label: "Activity", hint: "The name of the step that happened." },
  { role: "timestamp", label: "Timestamp", hint: "Puts the events of a case in order." },
];

type Choice = Record<ColumnRole, string>;

const initialChoice = ({ suggested }: ColumnRequest): Choice => ({
  case_id: suggested.case_id ?? "",
  activity: suggested.activity ?? "",
  timestamp: suggested.timestamp ?? "",
});

export default function ColumnDialog({ filename, request, busy, error, onSubmit, onCancel }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  const headerRow = useRef<HTMLTableRowElement>(null);
  const id = useId();
  const { preview, roles } = request;
  const [choice, setChoice] = useState<Choice>(() => initialChoice(request));
  /** Roles changed since the backend answered: its message no longer applies to them. */
  const [touched, setTouched] = useState<ReadonlySet<ColumnRole>>(new Set());
  const [submitted, setSubmitted] = useState(false);

  // Layout effect: close() gives the focus back to the control that opened the dialog,
  // but only while the dialog is still in the document.
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  // Every answer of the backend starts from its suggestion. The fields are disabled while
  // it works, which drops the focus: put it where the user has to continue.
  useEffect(() => {
    setChoice(initialChoice(request));
    setTouched(new Set());
    dialogRef.current?.querySelector<HTMLSelectElement>(`[data-role="${request.roles[0] ?? "case_id"}"]`)?.focus();
  }, [request]);
  useEffect(() => {
    if (error) submitRef.current?.focus();
  }, [error]);

  const roleOf = (column: string) => FIELDS.filter((f) => choice[f.role] === column);

  /** What is wrong with a field, or null. */
  const problem = (role: ColumnRole): string | null => {
    const column = choice[role];
    if (!column) return submitted || roles.includes(role) ? "Choose a column." : null;
    const other = roleOf(column).find((f) => f.role !== role);
    if (other) return `Already used for ${other.label}. Choose another column.`;
    return null;
  };

  function submit(e: FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    const invalid = FIELDS.find((f) => !choice[f.role] || roleOf(choice[f.role]).length > 1);
    if (invalid) document.getElementById(`${id}-${invalid.role}`)?.focus();
    else onSubmit(choice);
  }

  function choose(role: ColumnRole, column: string) {
    setChoice({ ...choice, [role]: column });
    setTouched(new Set([...touched, role]));
    // bring the column into view in the preview, which can be wider than the dialog
    const header = headerRow.current?.children[preview.columns.indexOf(column)];
    header?.scrollIntoView({ block: "nearest", inline: "center" });
  }

  return (
    <dialog
      ref={dialogRef}
      className="dialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-intro`}
      data-testid="column-dialog"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <form onSubmit={submit} noValidate>
        <h2 id={`${id}-title`}>Choose the columns</h2>
        <p id={`${id}-intro`} className="dialog-intro">
          {request.message && <strong>{request.message} </strong>}
          Tell us which columns of <span className="filename">{filename}</span> describe an event.
        </p>

        <div className="column-fields">
          {FIELDS.map(({ role, label, hint }) => {
            const wrong = problem(role);
            const check = !wrong && roles.includes(role) && !touched.has(role);
            return (
              <div key={role} className={`column-field ${wrong ? "invalid" : check ? "check" : ""}`}>
                <label htmlFor={`${id}-${role}`}>{label}</label>
                <select
                  id={`${id}-${role}`}
                  value={choice[role]}
                  disabled={busy}
                  aria-invalid={wrong !== null}
                  aria-describedby={`${id}-${role}-hint ${id}-${role}-note`}
                  data-role={role}
                  onChange={(e) => choose(role, e.target.value)}
                >
                  <option value="" disabled>Choose a column</option>
                  {preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
                <p id={`${id}-${role}-hint`} className="hint">{hint}</p>
                <p id={`${id}-${role}-note`} className={wrong ? "field-error" : "hint guess"}>
                  {wrong ? <><AlertIcon /> {wrong}</> : check && "This is our best guess. Please check it."}
                </p>
              </div>
            );
          })}
        </div>

        <h3 id={`${id}-preview`}>First rows of the file</h3>
        <div className="table-scroll" role="region" aria-labelledby={`${id}-preview`} tabIndex={0}>
          <table className="preview">
            <thead>
              <tr ref={headerRow}>
                {preview.columns.map((c) => {
                  const used = roleOf(c);
                  return (
                    <th key={c} scope="col" className={used.length ? "used" : ""}>
                      {c}
                      {used.length > 0 && <span className="role">{used.map((f) => f.label).join(", ")}</span>}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((v, j) => <td key={j} className={roleOf(preview.columns[j]).length ? "used" : ""}>{v}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {error && <p className="field-error" role="alert"><AlertIcon /> {error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onCancel} disabled={busy}>Cancel</button>
          <button ref={submitRef} type="submit" className="btn primary" disabled={busy}>{busy ? "Importing…" : "Import log"}</button>
        </div>
      </form>
    </dialog>
  );
}
