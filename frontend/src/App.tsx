import { Link, Route, Routes } from "react-router";
import ThisWeek from "./pages/ThisWeek";

export default function App() {
  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          FX Event Lens
        </Link>
        <span className="pair">GBP/USD</span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<ThisWeek />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </>
  );
}
