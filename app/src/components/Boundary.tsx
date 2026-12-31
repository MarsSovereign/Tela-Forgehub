import { Component } from "react";

/** One broken part must not leave a black window: shows what went wrong and a way back. The core and its queue go on meanwhile. */
export class Boundary extends Component<{ children: React.ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    const e = this.state.error;
    return e ? <div className="crash"><pre>{e.message}{"\n"}{e.stack}</pre><button className="primary" onClick={() => location.reload()}>↻</button></div> : this.props.children;
  }
}
