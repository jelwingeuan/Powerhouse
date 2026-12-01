import { Today } from "./Today";
import { useToday } from "./useToday";
import "./today.css";

function App() {
  return <Today model={useToday()} />;
}

export default App;
