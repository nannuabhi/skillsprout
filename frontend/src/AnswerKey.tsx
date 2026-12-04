import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { AnswerKey as AnswerKeyData } from "./api";
import { DAILY_SET_CHANGED_EVENT } from "./SettingsBar";
import RoundTabs from "./RoundTabs";

export default function AnswerKey() {
  const [data, setData] = useState<AnswerKeyData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedRound, setSelectedRound] = useState(0);

  useEffect(() => {
    const fetchKey = () => {
      fetch(`${API_BASE}/answer-key?round=${selectedRound}`)
        .then(res => res.json())
        .then(setData)
        .catch(() => setError("Could not reach the backend. Is it running?"));
    };

    fetchKey();
    window.addEventListener(DAILY_SET_CHANGED_EVENT, fetchKey);
    return () => window.removeEventListener(DAILY_SET_CHANGED_EVENT, fetchKey);
  }, [selectedRound]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Loading answer key...</p>;

  return (
    <div className="answer-key">
      <h2>
        Answer Key — {data.date} (Grade {data.grade})
        {data.round > 0 && ` — Extra Set ${data.round}`}
      </h2>
      <p className="hint">
        For checking answers directly, without photographing and submitting a sheet.
      </p>
      <RoundTabs selectedRound={selectedRound} onSelectRound={setSelectedRound} />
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
              <td>{data.answer_mode === "free_response" ? q.answer_text : `${q.answer}) ${q.answer_text}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
