import { Component } from 'react';

// Shared render-time error boundary for both substrates (GH #26): when a typed
// renderer throws, degrade to `fallback` so one malformed block/artifact can
// never take down the whole view or canvas. Stays failed once tripped.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
