const origin = (process.env.API_ORIGIN || 'http://127.0.0.1:8231').replace(/\/$/, '');
export default {
  ...(process.env.TWIGGY_STANDALONE === '1' ? {output:'standalone'} : {}),
  // Small SSE frames must reach the browser without waiting for a gzip buffer.
  compress: false,
  async rewrites() {
    return ['api/:path*', 'mcp', 'health'].map(path => ({
      source: '/' + path, destination: origin + '/' + path,
    }));
  },
  async headers() {
    return [{
      source: '/:path*',
      headers: [
        {key: 'X-Content-Type-Options', value: 'nosniff'},
        {key: 'Referrer-Policy', value: 'no-referrer'},
        {key: 'X-Frame-Options', value: 'DENY'},
        {key: 'Content-Security-Policy', value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"},
      ],
    }];
  },
};
