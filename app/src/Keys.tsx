import { modKey, PLACES, windows } from "./Shell";

/** Every key the app answers. */
function keys(mod: string): [string, string][] {
  return [
    [`${mod}1–${windows() ? "" : mod}${PLACES.length}`, `${PLACES.map((p) => p.name).join(", ")}. Hold ${mod.replace("+", "")} to see the digits.`],
    [`${mod}0`, "Health, which also opens from the top of the sidebar"],
    [`${mod},`, "Settings: your account size, your risk per idea and the look"],
    ["J K", "Next and previous row in a list; a row with a record opens it in the inspector"],
    [windows() ? "Hold Alt" : "Hold ⌥", "Source and age beside every number"],
    ["Tab", "Into a chart: the crosshair starts on the newest point and reads value, source and age"],
    ["← →", "Move the crosshair one point, five with ⇧, or to its ends with Home and End"],
    ["+ − 0", "Zoom in, out, reset"],
    ["Esc", "Clear the selection and close the inspector"],
    ["T", "Show as table, and back"],
    ["?", "This list"],
  ];
}

/** The one list of keys, for the ? sheet and the Guide. */
export const Keys = () => (
  <table className="keyt">
    <tbody>
      {keys(modKey()).map(([k, what]) => (
        <tr key={k}>
          <th scope="row">{k}</th>
          <td>{what}</td>
        </tr>
      ))}
    </tbody>
  </table>
);
