import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { PLACES, windows } from "./Shell";

/** Every key the app answers, for the ? sheet. */
function keys(mod: string): [string, string][] {
  return [
    [`${mod}1–${mod}9, ${mod}0`.replace("Ctrl+1–Ctrl+9", "Ctrl+1–9"), `${PLACES.map((p) => p.name).join(", ")}. Hold ${mod.replace("+", "")} to see the digits.`],
    [`${mod},`, "Settings: your account size and risk per idea"],
    ["J K", "Next and previous row in a list; a row with a record opens it in the inspector"],
    [windows() ? "Hold Alt" : "Hold ⌥", "Source and age beside every number"],
    ["Tab", "Into a chart: the crosshair starts on the newest point and reads value, source and age"],
    ["← →", "Move the crosshair one point, five with ⇧, or to its ends with Home and End"],
    ["+ − 0", "Zoom in, out, reset"],
    ["Esc", "Clear the selection and close the inspector"],
    ["T", "Show as table, and back"],
    ["Look", "At the foot of the sidebar: Approach or Gauge, the same data and keys in two layouts"],
    ["?", "This list"],
  ];
}

/** The ? sheet: every key, in words. Esc, Close or a click outside closes it. */
export default function KeySheet({ mod, onClose }: { mod: string; onClose: () => void }) {
  return (
    <ModalOverlay className="sheet-under" isOpen onOpenChange={(open) => !open && onClose()} isDismissable>
      <Modal className="sheet">
        <Dialog aria-label="Keyboard">
          <Heading slot="title" className="section-title">
            Keyboard <span className="sub">Every action works without a pointer</span>
          </Heading>
          <table className="keyt">
            <tbody>
              {keys(mod).map(([k, what]) => (
                <tr key={k}>
                  <th scope="row">{k}</th>
                  <td>{what}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="sheet-foot">
            <Button className="action" slot="close" autoFocus>
              Close
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
