// Verovio (LGPL-3.0), a JavaScript and WebAssembly module of about 8 MB, loaded the first time notes are engraved.
// One module; each use makes its own toolkit with its own options.

export interface Toolkit {
  setOptions(o: object): void;
  loadData(data: string): boolean;
  renderToSVG(page: number): string;
  renderToMIDI(): string;
  getPageCount(): number;
  destroy(): void;
}

let module: Promise<{ make(): Toolkit }> | null = null;

export function toolkit(options: object): Promise<Toolkit> {
  module ??= Promise.all([import('verovio/wasm'), import('verovio/esm')]).then(async ([wasm, esm]) => {
    const m = await wasm.default();
    return { make: () => new esm.VerovioToolkit(m) as unknown as Toolkit };
  });
  return module.then(({ make }) => {
    const tk = make();
    tk.setOptions(options);
    return tk;
  });
}
