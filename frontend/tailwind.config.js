/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#162238",
        muted: "#738097",
        canvas: "#f5f7fb",
        brand: "#4c6fff",
      },
      boxShadow: {
        panel: "0 12px 36px rgba(27, 44, 78, 0.07)",
      },
    },
  },
  plugins: [],
};
