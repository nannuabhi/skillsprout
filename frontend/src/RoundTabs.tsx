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

  if (rounds.length <= 1 && !showCreateButton) return null;

  return (
    <div className="round-tabs no-print">
      {rounds.map(r => (
        <button
          key={r}
          type="button"
          className={r === selectedRound ? "active" : ""}
          onClick={() => onSelectRound(r)}
        >
          {r === 0 ? "Main" : `Extra ${r}`}
        </button>
      ))}
      {showCreateButton && (
        <button type="button" className="round-tabs-add" onClick={createExtraSet} disabled={creating}>
          {creating ? "Generating..." : "+ Extra Set"}
        </button>
      )}
    </div>
  );
}
