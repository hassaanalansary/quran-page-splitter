/** A part that moves no byte for this long is given up, and sent again later. */
const STALLED_MS = 60_000;

/** Send one part of the file to its signed link. `onSent` hears how many bytes have left.
 *
 * By XMLHttpRequest, because `fetch` does not report the progress of an upload. The part
 * is a slice without a type, so no Content-Type is sent, as the link expects. */
export function sendPart(url: string, part: Blob, onSent: (bytes: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    let stalled: number | undefined;
    const waitForNextByte = () => {
      window.clearTimeout(stalled);
      stalled = window.setTimeout(() => request.abort(), STALLED_MS);
    };
    const fail = () => reject(new Error(`The part did not arrive (${request.status})`));

    request.open("PUT", url);
    request.upload.onprogress = (event) => {
      waitForNextByte();
      onSent(event.loaded);
    };
    request.onload = () => (request.status === 200 ? resolve() : fail());
    request.onerror = fail;
    request.onabort = fail;
    request.onloadend = () => window.clearTimeout(stalled);
    waitForNextByte();
    request.send(part);
  });
}
