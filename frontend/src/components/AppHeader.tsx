import { Link, NavLink } from "react-router";
import PairSwitch from "./PairSwitch";
import styles from "./AppHeader.module.css";

export default function AppHeader() {
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link to="/" className={styles.brand}>
          FX Event Lens
        </Link>
        <nav aria-label="Pages" className={styles.nav}>
          <NavLink to="/" end>
            This week
          </NavLink>
          <NavLink to="/backtest">Backtest</NavLink>
        </nav>
        <PairSwitch />
      </div>
    </header>
  );
}
