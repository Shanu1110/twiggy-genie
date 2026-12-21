const origin = (process.env.API_ORIGIN || 'http://127.0.0.1:8231').replace(/\/$/, '');
export default {
  async rewrites() {
    return ['api/:path*', 'mcp', 'health'].map(path => ({
      source: '/' + path, destination: origin + '/' + path,
    }));
  },
};
