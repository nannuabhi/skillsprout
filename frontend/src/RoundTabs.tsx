import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { Rounds } from "./api";
import { DAILY_SET_CHANGED_EVENT } from "./SettingsBar";

interface RoundTabsProps {
  selectedRound: number;
  onSelectRound: (round: number) => void;
  showCreateButton?: boolean;
}

export default function RoundTabs({ selectedRound, onSelectRound, showCreateButton }: RoundTabsProps) {
  const [rounds, setRounds] = useState<number[]>([0]);
  const [creating, setCreating] = useState(false);
  const [deletingRound, setDeletingRound] = useState<number | null>(null);

  useEffect(() => {
    const fetchRounds = () => {
      fetch(`${API_BASE}/daily-set/rounds`)
        .then(res => res.json())
        .then((data: Rounds) => setRounds(data.rounds.length ? data.rounds : [0]))
        .catch(() => {});
    };

    fetchRounds();
    window.addEventListener(DAILY_SET_CHANGED_EVENT, fetchRounds);
    return () => window.removeEventListener(DAILY_SET_CHANGED_EVENT, fetchRounds);
  }, []);

  const createExtraSet = async () => {
    setCreating(true);
    try {
      const res = await fetch(`${API_BASE}/daily-set/extra`, { method: "POST" });
      const data = await res.json();
      setRounds(prev => (prev.includes(data.round) ? prev : [...prev, data.round]));
      onSelectRound(data.round);
      window.dispatchEvent(new CustomEvent(DAILY_SET_CHANGED_EVENT));
    } finally {
      setCreating(false);
    }
  };

  const deleteRound = async (round: number) => {
    if (!window.confirm(`Remove Extra ${round}? This can't be undone, including any graded results for it.`)) return;
    setDeletingRound(round);
    try {
      await fetch(`${API_BASE}/daily-set?round=${round}`, { method: "DELETE" });
      setRounds(prev => prev.filter(r => r !== round));
      if (selectedRound === round) onSelectRound(0);
    } finally {
      setDeletingRound(null);
    }
  };

  if (rounds.length <= 1 && !showCreateButton) return null;

  return (
    <div className="round-tabs no-print">
      {rounds.map(r => (
        <div key={r} className="round-tab">
          <button
            type="button"
            className={r === selectedRound ? "active" : ""}
            onClick={() => onSelectRound(r)}
            disabled={deletingRound === r}
          >
            {r === 0 ? "Main" : `Extra ${r}`}
          </button>
          {r > 0 && (
            <button
              type="button"
              className="round-tab-remove"
              title={`Remove Extra ${r}`}
              onClick={() => deleteRound(r)}
              disabled={deletingRound === r}
            >
              ×
            </button>
          )}
        </div>
      ))}
      {showCreateButton && (
        <button type="button" className="round-tabs-add" onClick={createExtraSet} disabled={creating}>
          {creating ? "Generating..." : "+ Extra Set"}
        </button>
      )}
    </div>
  );
}
