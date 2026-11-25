import { useState } from "react";
import { API_BASE } from "./api";
import type { GradeResponse } from "./api";

export default function SubmitAnswerSheet() {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<GradeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!file) return alert("Choose or take a photo of the completed answer sheet first.");
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch(`${API_BASE}/grade`, { method: "POST", body: formData });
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
        Take a clear photo of the completed answer sheet (good lighting, answers legible),
        then submit it for grading.
      </p>
      <input
        type="file"
        accept="image/*"
        capture="environment"
        onChange={e => setFile(e.target.files?.[0] ?? null)}
      />
      <button onClick={submit} disabled={submitting}>
        {submitting ? "Grading..." : "Submit for Grading"}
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
