import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { PerformanceRow } from "./api";

export default function Progress() {
  const [rows, setRows] = useState<PerformanceRow[]>([]);

  useEffect(() => {
    fetch(`${API_BASE}/performance`)
      .then(res => res.json())
      .then(setRows)
      .catch(() => setRows([]));
  }, []);

  const byTopic = rows.reduce<Record<string, { correct: number; total: number }>>((acc, r) => {
    const existing = acc[r.topic] ?? { correct: 0, total: 0 };
    acc[r.topic] = { correct: existing.correct + r.correct, total: existing.total + r.total };
    return acc;
  }, {});

  return (
    <div className="progress-view">
      <h2>Progress by Topic</h2>
      {Object.keys(byTopic).length === 0 ? (
        <p>No graded answer sheets yet. Submit one to start tracking progress.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Topic</th>
              <th>Accuracy</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(byTopic)
              .sort((a, b) => a[1].correct / a[1].total - b[1].correct / b[1].total)
              .map(([topic, { correct, total }]) => (
                <tr key={topic}>
                  <td>{topic}</td>
                  <td>{correct}/{total} ({Math.round((correct / total) * 100)}%)</td>
                </tr>
              ))}
          </tbody>
        </table>
      )}
      <p className="hint">
        Topics with lower accuracy get more questions in upcoming daily sets automatically.
      </p>
    </div>
  );
}
