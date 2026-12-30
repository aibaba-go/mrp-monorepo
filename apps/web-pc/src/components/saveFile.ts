/** Gives a file to the person, as if a link to it had been pressed. */
export function save(file: Blob, name: string) {
  const address = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  // not at once: some browsers read it only after a moment
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}
