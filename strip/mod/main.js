import { View } from "gpui-kit";
import { v_flex } from "gpui-base";

export default class Team extends View {
  render(cx) {
    return v_flex().id("team-root").size_full().p(8).child("No teams running");
  }
}
