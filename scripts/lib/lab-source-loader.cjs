// Export the tested lab as text, never as executable JavaScript.
module.exports = function labSource(source) {
  return `export default ${JSON.stringify(source)};`;
};
