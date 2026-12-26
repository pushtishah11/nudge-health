// The dashboard's pages, by address. Sign-in links open /sign-in#token=...
import { BrowserRouter, Route, Routes } from "react-router";

import { Home } from "./pages/Home";
import { NotFound } from "./pages/NotFound";
import { Setup } from "./pages/Setup";
import { SignIn } from "./pages/SignIn";
import { SignUp } from "./pages/SignUp";
import { Today } from "./pages/Today";
import { SignedIn } from "./SignedIn";

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}

// Apart from the router, so tests can start at any address.
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/sign-up" element={<SignUp />} />
      <Route path="/sign-in" element={<SignIn />} />
      {/* Everything here needs a signed-in person; SignedIn sends them where they belong. */}
      <Route element={<SignedIn />}>
        <Route path="/setup" element={<Setup />} />
        <Route path="/" element={<Home />} />
        <Route path="/today" element={<Today />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
