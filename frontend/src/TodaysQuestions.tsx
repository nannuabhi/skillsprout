import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { DailySet } from "./api";

const SUBJECT_LABELS: Record<string, string> = {
  math: "Math",
  science: "Science",
  english: "English",
};

export default function TodaysQuestions() {
  const [dailySet, setDailySet] = useState<DailySet | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/daily-set`)
      .then(res => res.json())
      .then(setDailySet)
      .catch(() => setError("Could not reach the backend. Is it running?"));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!dailySet) return <p>Loading today's questions...</p>;

  return (
    <div className="questions-sheet">
      <h2>Today's Questions — {dailySet.date}</h2>
      <p className="hint">
        Answer on a separate sheet of paper, numbering each answer to match the question
        number below (e.g. "1. B"). When done, use "Submit Answer Sheet" to photograph and grade it.
      </p>
      <ol className="questions-list">
        {dailySet.questions.map(q => (
          <li key={q.number} className="question-item">
            <span className="question-subject">{SUBJECT_LABELS[q.subject] ?? q.subject}</span>
            <div className="question-text">{q.question}</div>
            <ul className="choices-list">
              {Object.entries(q.choices).map(([letter, text]) => (
                <li key={letter}>
                  <strong>{letter})</strong> {text}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}
