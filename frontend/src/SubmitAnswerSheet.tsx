import { useState } from "react";
import { API_BASE } from "./api";
import type { GradeResponse } from "./api";
import RoundTabs from "./RoundTabs";

export default function SubmitAnswerSheet() {
  const [files, setFiles] = useState<File[]>([]);
  const [selectedRound, setSelectedRound] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<GradeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const removePage = (index: number) => {
    setFiles(prev => prev.filter((_, i) => i !== index));
  };

  const submit = async () => {
    if (files.length === 0) return alert("Choose or take photos of the completed answer sheet first.");
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const formData = new FormData();
      for (const f of files) formData.append("files", f);
      const res = await fetch(`${API_BASE}/grade?round=${selectedRound}`, { method: "POST", body: formData });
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

  return (
    <div className="submit-sheet">
      <h2>Submit Answer Sheet</h2>
      <p className="hint">
        Take clear photos of the completed answer sheet, one per page (good lighting, answers
        legible), in order, then submit them together for grading.
      </p>
      <RoundTabs selectedRound={selectedRound} onSelectRound={setSelectedRound} />
      <input
        type="file"
        accept="image/*"
        capture="environment"
        multiple
        onChange={e => setFiles(Array.from(e.target.files ?? []))}
      />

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
