import { useEffect, useRef, useState } from "react";
import { API_BASE } from "./api";
import type { GradeResponse, PendingResponse, PendingSet, Rounds } from "./api";

// Local (not UTC) calendar date, to match the backend's date.today().isoformat().
function localDateString(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function optionLabel(opt: PendingSet, todayStr: string): string {
  const dayLabel = opt.date === todayStr ? "Today" : opt.date;
  const roundLabel = opt.round === 0 ? "Main" : `Extra ${opt.round}`;
  return `${dayLabel} — ${roundLabel}`;
}

export default function SubmitAnswerSheet() {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [options, setOptions] = useState<PendingSet[] | null>(null);
  const [selected, setSelected] = useState<PendingSet | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<GradeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const todayStr = localDateString(new Date());
    Promise.all([
      fetch(`${API_BASE}/daily-set/pending`).then(res => res.json()) as Promise<PendingResponse>,
      fetch(`${API_BASE}/daily-set/rounds`).then(res => res.json()) as Promise<Rounds>,
    ])
      .then(([pendingData, roundsData]) => {
        // Every round that exists for TODAY is always offered, graded or
        // not - so Main vs Extra is always an explicit, visible choice, not
        // just whichever one happens to still need grading. Older ungraded
        // days from the backlog are added after that.
        const merged: PendingSet[] = roundsData.rounds.map(round => ({ date: todayStr, round }));
        for (const p of pendingData.pending) {
          if (!merged.some(o => o.date === p.date && o.round === p.round)) merged.push(p);
        }
        merged.sort((a, b) => (a.date === b.date ? a.round - b.round : a.date < b.date ? -1 : 1));
        setOptions(merged);
        // Default to the oldest still-ungraded day/round if any, else today's Main set.
        const defaultOpt =
          pendingData.pending[0] ?? merged.find(o => o.date === todayStr && o.round === 0) ?? merged[0];
        setSelected(defaultOpt);
      })
      .catch(() => {
        setOptions([{ date: todayStr, round: 0 }]);
        setSelected({ date: todayStr, round: 0 });
      });
  }, []);

  const removePage = (index: number) => {
    setFiles(prev => prev.filter((_, i) => i !== index));
  };

  const submit = async () => {
    if (!selected) return;
    if (files.length === 0) return alert("Choose or take photos of the completed answer sheet first.");
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const formData = new FormData();
      for (const f of files) formData.append("files", f);
      const res = await fetch(
        `${API_BASE}/grade?for_date=${selected.date}&round=${selected.round}`,
        { method: "POST", body: formData }
      );
      if (!res.ok) {
        const body = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(body.detail || "Grading failed");
      }
      setResult(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Grading failed");
    } finally {
      setSubmitting(false);
    }
  };

  const todayStr = localDateString(new Date());

  return (
    <div className="submit-sheet">
      <h2>Submit Answer Sheet</h2>
      <p className="hint">
        Take clear photos of the completed answer sheet, one per page (good lighting, answers
        legible), in order, then submit them together for grading.
      </p>

      {options && selected && (
        <p className="hint no-print">
          Grading for:{" "}
          <select
            className="grading-for-select"
            value={`${selected.date}-${selected.round}`}
            onChange={e => {
              const opt = options.find(o => `${o.date}-${o.round}` === e.target.value);
              if (opt) setSelected(opt);
            }}
          >
            {options.map(opt => (
              <option key={`${opt.date}-${opt.round}`} value={`${opt.date}-${opt.round}`}>
                {optionLabel(opt, todayStr)}
              </option>
            ))}
          </select>
        </p>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        multiple
        style={{ display: "none" }}
        onChange={e => setFiles(prev => [...prev, ...Array.from(e.target.files ?? [])])}
      />
      <button type="button" className="choose-photos-btn" onClick={() => fileInputRef.current?.click()}>
        {files.length === 0 ? "Choose Photos" : "Add Another Photo"}
      </button>

      {files.length > 0 && (
        <div className="page-thumbs">
          {files.map((f, i) => (
            <div key={i} className="page-thumb">
              <img src={URL.createObjectURL(f)} alt={`Page ${i + 1}`} />
              <span>Page {i + 1}</span>
              <button type="button" onClick={() => removePage(i)}>Remove</button>
            </div>
          ))}
        </div>
      )}

      <button onClick={submit} disabled={submitting}>
        {submitting ? "Grading..." : `Submit ${files.length > 1 ? `${files.length} Pages` : "for Grading"}`}
      </button>

      {error && <p className="error">{error}</p>}

      {result && (
        <div className="grade-result">
          <h3>Score: {result.score}</h3>
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Question</th>
                <th>Your Answer</th>
                <th>Correct Answer</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {result.results.map(r => (
                <tr key={r.number} className={r.correct ? "row-correct" : "row-incorrect"}>
                  <td>{r.number}</td>
                  <td>{r.question}</td>
                  <td>{r.student_answer ?? "—"}</td>
                  <td>{r.correct ? "—" : `${r.correct_answer}) ${r.correct_answer_text}`}</td>
                  <td>{r.correct ? "Correct" : "Incorrect"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
