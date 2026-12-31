import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SSEI — Sanjay Saraf Educational Institute | Interactive AI Counselor",
  description:
    "Explore CFA, FRM, CA, and Finance programs at Sanjay Saraf Educational Institute (SSEI) with our interactive voice AI counselor.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
