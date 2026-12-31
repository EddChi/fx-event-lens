import { Link, NavLink } from "react-router";
import PairSwitch from "./PairSwitch";
import SideSwitch from "./SideSwitch";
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
          <NavLink to="/events">Events</NavLink>
          <NavLink to="/backtest">Backtest</NavLink>
          <NavLink to="/paper">Paper trading</NavLink>
          <NavLink to="/outlook">Outlook</NavLink>
          <NavLink to="/alerts">Alerts</NavLink>
          <NavLink to="/trades">My trades</NavLink>
        </nav>
        <div className={styles.switches}>
          <PairSwitch />
          <SideSwitch />
        </div>
      </div>
    </header>
  );
}
