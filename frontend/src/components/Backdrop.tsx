/**
 * Lined paper with a lens, a marked sheet, a voice and some code at its edges.
 * It stays in place while the page scrolls, and only its edges have shapes, so
 * text on top of it stays easy to read.
 */
export function Backdrop() {
  return (
    <div
      aria-hidden="true"
      className="paper pointer-events-none fixed inset-0 -z-10 overflow-hidden"
    >
      {/* The lens over a marked line */}
      <svg
        viewBox="0 0 520 520"
        className="absolute -top-16 -right-52 size-80 sm:-right-36 sm:size-[32rem]"
        fill="none"
        strokeLinecap="round"
      >
        <path d="M130 384L36 478" stroke="#dcdffc" strokeWidth="46" />
        <circle cx="270" cy="244" r="190" fill="#fafaff" stroke="#dcdffc" strokeWidth="30" />
        <path d="M128 196h290" stroke="#e7e9fd" strokeWidth="18" />
        <path d="M112 248h316" stroke="#fff2b8" strokeWidth="40" strokeLinecap="butt" />
        <path d="M130 300h230" stroke="#e7e9fd" strokeWidth="18" />
      </svg>

      {/* A marked answer */}
      <svg
        viewBox="0 0 360 440"
        className="absolute -right-16 -bottom-40 hidden w-96 -rotate-[14deg] md:block"
        fill="none"
        strokeLinecap="round"
      >
        <rect x="8" y="8" width="344" height="424" rx="28" fill="#fafaff" stroke="#dcdffc" strokeWidth="8" />
        <path d="M50 72h170M50 176h250M50 280h210M50 332h250" stroke="#e7e9fd" strokeWidth="16" />
        <path d="M46 124h250M46 228h150" stroke="#fff2b8" strokeWidth="32" strokeLinecap="butt" />
      </svg>

      {/* Code */}
      <svg
        viewBox="0 0 200 160"
        className="absolute bottom-[6%] left-[40%] hidden w-36 -rotate-12 xl:block"
        fill="none"
        stroke="#dcdffc"
        strokeWidth="13"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M60 30L16 80l44 50M140 30l44 50-44 50M116 20L84 140" />
      </svg>

      {/* A voice */}
      <svg
        viewBox="0 0 260 120"
        className="absolute bottom-[5%] left-14 hidden w-52 -rotate-6 lg:block"
        fill="none"
        stroke="#dcdffc"
        strokeWidth="13"
        strokeLinecap="round"
      >
        <path d="M14 50v20M43 34v52M101 40v40M130 22v76M188 30v60M246 52v16" />
        <path d="M72 14v92M159 8v104M217 42v36" stroke="#ffeda0" />
      </svg>
    </div>
  )
}
