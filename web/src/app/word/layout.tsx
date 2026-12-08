import Script from "next/script";
import React from "react";

export default function WordTaskpaneLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <>
      <Script id="rulebook-preserve-history" strategy="beforeInteractive">
        {`
          (function () {
            if (typeof window !== "undefined" && window.history) {
              window.__rulebookSavedHistory = {
                pushState: window.history.pushState.bind(window.history),
                replaceState: window.history.replaceState.bind(window.history),
              };
            }
          })();
        `}
      </Script>
      <Script
        src="https://appsforoffice.microsoft.com/lib/1/hosted/office.js"
        strategy="beforeInteractive"
      />
      <Script id="rulebook-restore-history" strategy="beforeInteractive">
        {`
          (function () {
            if (typeof window !== "undefined" && window.__rulebookSavedHistory && window.history) {
              if (!window.history.replaceState) {
                window.history.replaceState = window.__rulebookSavedHistory.replaceState;
              }
              if (!window.history.pushState) {
                window.history.pushState = window.__rulebookSavedHistory.pushState;
              }
            }
          })();
        `}
      </Script>
      {children}
    </>
  );
}
