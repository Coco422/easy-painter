declare module 'libheif-js/libheif-wasm/libheif-bundle.mjs' {
  interface HeifImage {
    is_primary(): boolean
    get_width(): number
    get_height(): number
    has_alpha_channel(): boolean
    display(target: ImageData, callback: (result: ImageData | null) => void): void
  }
  export default function createHeif(): {
    HeifDecoder: new () => { decode(bytes: Uint8Array): HeifImage[] }
  }
}
