const origin = (process.env.API_ORIGIN || 'http://127.0.0.1:8231').replace(/\/$/, '');
export default {
  // Small SSE frames must reach the browser without waiting for a gzip buffer.
  compress: false,
  async rewrites() {
    return ['api/:path*', 'mcp', 'health'].map(path => ({
      source: '/' + path, destination: origin + '/' + path,
    }));
  },
};
