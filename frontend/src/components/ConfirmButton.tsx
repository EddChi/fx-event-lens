import { useState } from "react";
import styles from "./ConfirmButton.module.css";

interface ConfirmProps {
  label: string;
  question: string;
  yes: string;
  act: () => Promise<unknown>;
  onDone: () => void;
}

/** A button that asks once before it acts. */
export default function ConfirmButton({ label, question, yes, act, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    try {
      await act();
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (!asking) {
    return (
      <button type="button" className={styles.button} onClick={() => setAsking(true)}>
        {label}
      </button>
    );
  }
  return (
    <span className={styles.confirm}>
      <span className="small">{question}</span>
      <button type="button" className={styles.button} onClick={confirm}>
        {yes}
      </button>
      <button type="button" className={styles.button} onClick={() => setAsking(false)}>
        Cancel
      </button>
      {error && (
        <span role="alert" className="small">
          {error}
        </span>
      )}
    </span>
  );
}
