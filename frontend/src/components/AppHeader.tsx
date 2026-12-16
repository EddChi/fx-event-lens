import { Link } from "react-router";
import PairSwitch from "./PairSwitch";
import styles from "./AppHeader.module.css";

export default function AppHeader() {
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.brand}>
          FX Event Lens
        </Link>
        <PairSwitch />
      </div>
    </header>
  );
}
