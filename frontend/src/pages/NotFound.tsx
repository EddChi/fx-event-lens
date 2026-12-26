import { Link } from "react-router";
import Panel from "../components/Panel";
import { usePageTitle } from "../usePageTitle";

export default function NotFound() {
  usePageTitle("Page not found");
  return (
    <Panel title="Page not found" level={1}>
      <p>
        There is nothing at this address. <Link to="/">Back to this week</Link>
      </p>
    </Panel>
  );
}
