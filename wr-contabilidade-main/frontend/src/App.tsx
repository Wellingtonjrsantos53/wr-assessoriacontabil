import { Routes, Route } from "react-router-dom";
import AdminLogin from "@/pages/AdminLogin";
import ClientLogin from "@/pages/ClientLogin";
import SiteRedirect from "@/pages/SiteRedirect";

// One <Route> per page in src/pages; BrowserRouter already wraps this in main.tsx.
// The institutional site and the ticket portal are static files under public/wr/.
export default function App() {
  return (
    <Routes>
      <Route path="/admin/login" element={<AdminLogin />} />
      <Route path="/cliente/login" element={<ClientLogin />} />
      <Route path="/admin" element={<SiteRedirect to="/admin/login" />} />
      <Route path="*" element={<SiteRedirect to="/wr/index.html" />} />
    </Routes>
  );
}
