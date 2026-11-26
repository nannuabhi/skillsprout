import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { AnswerKey as AnswerKeyData } from "./api";

export default function AnswerKey() {
  const [data, setData] = useState<AnswerKeyData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/answer-key`)
      .then(res => res.json())
      .then(setData)
      .catch(() => setError("Could not reach the backend. Is it running?"));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Loading answer key...</p>;

  return (
    <div className="answer-key">
      <h2>Answer Key — {data.date} (Grade {data.grade})</h2>
      <p className="hint">
        For checking answers directly, without photographing and submitting a sheet.
      </p>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Question</th>
            <th>Correct Answer</th>
          </tr>
        </thead>
        <tbody>
          {data.questions.map(q => (
            <tr key={q.number}>
              <td>{q.number}</td>
              <td>{q.question}</td>
              <td>{q.answer}) {q.answer_text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
