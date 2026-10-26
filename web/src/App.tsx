import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { GuestOnly } from "./components/GuestOnly";
import { RequireAuth } from "./components/RequireAuth";
import { AuthPage } from "./pages/AuthPage";
import { HandoffsPage } from "./pages/HandoffsPage";
import { HomePage } from "./pages/HomePage";
import { ModuleDetailPage } from "./pages/ModuleDetailPage";
import { ProjectDetailPage } from "./pages/ProjectDetailPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { RevisionDetailPage } from "./pages/RevisionDetailPage";
import { AuthProvider } from "./stores/auth";

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route element={<GuestOnly />}>
            <Route path="/signin" element={<AuthPage mode="signin" />} />
            <Route path="/signup" element={<AuthPage mode="signup" />} />
          </Route>
          <Route element={<RequireAuth />}>
            <Route element={<AppShell />}>
              <Route path="/projects" element={<ProjectsPage />} />
              <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
              <Route path="/modules/:moduleId" element={<ModuleDetailPage />} />
              <Route
                path="/revisions/:revisionId"
                element={<RevisionDetailPage />}
              />
              <Route path="/handoffs" element={<HandoffsPage />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
