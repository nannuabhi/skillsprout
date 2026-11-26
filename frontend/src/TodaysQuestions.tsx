import { useEffect, useRef, useState } from "react";
import { API_BASE } from "./api";
import type { DailySet } from "./api";
import { DAILY_SET_CHANGED_EVENT } from "./SettingsBar";

const SUBJECT_LABELS: Record<string, string> = {
  math: "Math",
  science: "Science",
  english: "English",
};

// Local (not UTC) calendar date, to match the backend's date.today().isoformat().
function localDateString(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export default function TodaysQuestions() {
  const [dailySet, setDailySet] = useState<DailySet | null>(null);
  const [error, setError] = useState<string | null>(null);
  const currentDateRef = useRef<string | null>(null);

  useEffect(() => {
    const fetchToday = () => {
      fetch(`${API_BASE}/daily-set`)
        .then(res => res.json())
        .then((data: DailySet) => {
          currentDateRef.current = data.date;
          setDailySet(data);
        })
        .catch(() => setError("Could not reach the backend. Is it running?"));
    };

    fetchToday();

    // Catches the case where the tab is left open across midnight: a reload
    // already gets fresh data (new mount -> fetchToday runs again), but
    // nothing else would notice the date changed while the tab just sits
    // open. Re-check whenever the tab regains focus (e.g. phone screen
    // turning back on) and refetch only if the calendar date has actually moved on.
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        const todayStr = localDateString(new Date());
        if (currentDateRef.current && currentDateRef.current !== todayStr) {
          fetchToday();
        }
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener(DAILY_SET_CHANGED_EVENT, fetchToday);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener(DAILY_SET_CHANGED_EVENT, fetchToday);
    };
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!dailySet) return <p>Loading today's questions...</p>;

  return (
    <div className="questions-sheet">
      <div className="questions-header">
        <h2>Today's Questions — {dailySet.date} (Grade {dailySet.grade})</h2>
        <button className="no-print" onClick={() => window.print()}>Print</button>
      </div>
      <p className="hint no-print">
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
