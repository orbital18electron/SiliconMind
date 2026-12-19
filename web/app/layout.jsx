import "./style.css";
export const metadata = {
  title: "SiliconMind · Experiment workbench",
  description: "Compare VLSI placement algorithms locally.",
};
export default function Layout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
