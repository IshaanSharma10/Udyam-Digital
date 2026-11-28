import { Routes, Route } from "react-router-dom";
import { JourneyProvider } from "./journey/JourneyContext";
import Start from "./pages/customer/Start";
import FullStory from "./pages/customer/FullStory";
import Advisor from "./pages/customer/Advisor";
import Quote from "./pages/customer/Quote";
import ConsentKyc from "./pages/customer/ConsentKyc";
import Checkout from "./pages/customer/Checkout";
import Tracker from "./pages/customer/Tracker";
import BusinessLogin from "./pages/customer/BusinessLogin";
import BusinessDashboard from "./pages/customer/BusinessDashboard";
import StaffLayout from "./pages/staff/StaffLayout";
import BackOffice from "./pages/staff/BackOffice";
import PausedOrders from "./pages/staff/PausedOrders";
import InsightsPage from "./pages/staff/InsightsPage";
import Simulator from "./pages/staff/Simulator";

export default function App() {
  return (
    <JourneyProvider>
      <Routes>
        <Route path="/" element={<Start />} />
        <Route path="/full-story" element={<FullStory />} />
        <Route path="/advisor" element={<Advisor />} />
        <Route path="/quote" element={<Quote />} />
        <Route path="/kyc" element={<ConsentKyc />} />
        <Route path="/checkout" element={<Checkout />} />
        <Route path="/tracker" element={<Tracker />} />
        <Route path="/business/login" element={<BusinessLogin />} />
        <Route path="/business/:gstin" element={<BusinessDashboard />} />

        <Route path="/staff" element={<StaffLayout />}>
          <Route path="leads" element={<BackOffice />} />
          <Route path="paused" element={<PausedOrders />} />
          <Route path="insights" element={<InsightsPage />} />
          <Route path="simulator" element={<Simulator />} />
        </Route>
      </Routes>
    </JourneyProvider>
  );
}
