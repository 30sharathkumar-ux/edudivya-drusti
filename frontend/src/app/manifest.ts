import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Divya Drishti",
    short_name: "Divya Drishti",
    description: "You live your life. Divya Drishti keeps an eye.",
    start_url: "/dashboard",
    display: "standalone",
    background_color: "#F9F8F5",
    theme_color: "#047857",
    icons: [
      { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
      { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "maskable" },
    ],
  };
}
