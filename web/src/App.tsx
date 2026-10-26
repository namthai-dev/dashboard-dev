import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AuthPage } from "./pages/AuthPage";
import { HomePage } from "./pages/HomePage";
import { AuthProvider } from "./stores/auth";

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/signin" element={<AuthPage mode="signin" />} />
          <Route path="/signup" element={<AuthPage mode="signup" />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
