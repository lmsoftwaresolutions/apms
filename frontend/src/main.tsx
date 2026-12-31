import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ThemeProvider } from "./context/ThemeContext";
import { AuthProvider } from "./context/AuthContext";
import { App } from "./App";
import { PlatformApp } from "./platform/PlatformApp";
import "./styles.css";

const isPlatformPortal = window.location.pathname.startsWith("/platform");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isPlatformPortal ? (
      <PlatformApp />
    ) : (
      <BrowserRouter>
        <ThemeProvider>
          <AuthProvider>
            <App />
          </AuthProvider>
        </ThemeProvider>
      </BrowserRouter>
    )}
  </StrictMode>,
);
