/** Left panel, top: the open event log, its size and the columns that were used. */
import { formatCount } from "../format";
import type { LogSummary, UploadResponse } from "../types/graph";
import { FileIcon } from "./Icons";

interface Props {
  upload: UploadResponse | null;
  /** Summary after the activity filter; falls back to the one of the upload. */
  summary: LogSummary | null;
  busy: boolean;
  onOpen: () => void;
  onChangeColumns: () => void;
}

export default function LogPanel({ upload, summary, busy, onOpen, onChangeColumns }: Props) {
  const size = summary ?? upload?.summary ?? null;
  return (
    <section>
      <h2>Event log</h2>
      {upload && (
        <>
          <p className="log-name"><FileIcon /> <span className="filename">{upload.filename}</span></p>
          {size && (
            <dl className="log-size">
              <div><dt>Cases</dt><dd>{formatCount(size.num_cases)}</dd></div>
              <div><dt>Events</dt><dd>{formatCount(size.num_events)}</dd></div>
              <div><dt>Activities</dt><dd>{formatCount(size.num_activities)}</dd></div>
              <div><dt>Variants</dt><dd>{formatCount(size.num_variants)}</dd></div>
            </dl>
          )}
          {upload.preview && upload.columns && (
            <>
              <h3>Columns</h3>
              <dl className="pairs">
                <div><dt>Case ID</dt><dd>{upload.columns.case_id}</dd></div>
                <div><dt>Activity</dt><dd>{upload.columns.activity}</dd></div>
                <div><dt>Timestamp</dt><dd>{upload.columns.timestamp}</dd></div>
              </dl>
              <button className="link" onClick={onChangeColumns} disabled={busy}>Change columns</button>
            </>
          )}
        </>
      )}
      <button className="btn wide" onClick={onOpen} disabled={busy}>
        {upload ? "Open another log" : "Open event log"}
      </button>
    </section>
  );
}
