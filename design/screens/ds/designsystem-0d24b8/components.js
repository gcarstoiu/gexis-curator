/* The five components of the Gexis design system (namespace DesignSystem_0d24b8)
   that the curator screens import: Toggle, Artwork, SectionLabel, Icon and
   SettingRow. Copied unchanged from the canvas's _ds_bundle.js on 15 December
   2026, for reference only: nothing loads this file. */

// controls/Toggle.jsx
try { (() => {
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
/* A settings switch. Acts immediately — no sheet, no confirm. It is the only
   settings row type that changes a value without opening something. */

function Toggle({
  checked = false,
  disabled = false,
  onChange,
  label,
  style,
  ...rest
}) {
  return /*#__PURE__*/React.createElement("button", _extends({
    type: "button",
    role: "switch",
    "aria-checked": checked,
    "aria-label": label,
    disabled: disabled,
    onClick: disabled ? undefined : () => onChange && onChange(!checked),
    style: {
      width: 60,
      height: 34,
      flexShrink: 0,
      position: 'relative',
      border: `1px solid ${checked ? 'rgba(126,214,188,0.5)' : 'var(--line-strong)'}`,
      borderRadius: 17,
      padding: 0,
      boxSizing: 'border-box',
      background: checked ? 'rgba(126,214,188,0.32)' : 'rgba(233,238,242,0.08)',
      opacity: disabled ? 0.4 : 1,
      transition: `background var(--dur-press) var(--ease)`,
      WebkitTapHighlightColor: 'transparent',
      ...style
    }
  }, rest), /*#__PURE__*/React.createElement("span", {
    style: {
      position: 'absolute',
      top: 3,
      left: checked ? 29 : 3,
      width: 26,
      height: 26,
      borderRadius: '50%',
      display: 'block',
      background: checked ? 'var(--accent-lms)' : 'rgba(233,238,242,0.6)',
      transition: `left var(--dur-press) var(--ease)`
    }
  }));
}
Object.assign(__ds_scope, { Toggle });
})(); } catch (e) { __ds_ns.__errors.push({ path: "controls/Toggle.jsx", error: String((e && e.message) || e) }); }

// display/Artwork.jsx
try { (() => {
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
/* Album art, at any size, with its own empty state.

   The well keeps its exact size whether or not an image resolves, so the
   screen never reflows between a track with art and one without. Bluetooth
   supplies none, ever; other sources may simply not have answered yet, which
   is why the empty state says "artwork pending" rather than reading as an
   error. */

function Artwork({
  src,
  size = 'var(--art)',
  radius = 'var(--r-card)',
  note = 'artwork pending',
  lift = true,
  style,
  ...rest
}) {
  const [failed, setFailed] = React.useState(false);
  const empty = !src || failed;
  return /*#__PURE__*/React.createElement("div", _extends({
    style: {
      position: 'relative',
      width: size,
      height: size,
      flexShrink: 0,
      borderRadius: radius,
      overflow: 'hidden',
      background: 'var(--bg-well)',
      boxShadow: lift ? 'var(--lift-art)' : 'none',
      ...style
    }
  }, rest), !empty && /*#__PURE__*/React.createElement("img", {
    src: src,
    alt: "",
    onError: () => setFailed(true),
    style: {
      width: '100%',
      height: '100%',
      objectFit: 'cover',
      display: 'block'
    }
  }), empty && /*#__PURE__*/React.createElement("div", {
    style: {
      position: 'absolute',
      inset: 0,
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 20,
      background: 'linear-gradient(160deg, rgba(126,214,188,0.07), rgba(242,164,143,0.06))'
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      width: '22%',
      aspectRatio: '1',
      borderRadius: '50%',
      border: '2px solid rgba(126,214,188,0.4)',
      display: 'grid',
      placeItems: 'center'
    }
  }, /*#__PURE__*/React.createElement("span", {
    style: {
      width: '24%',
      aspectRatio: '1',
      borderRadius: '50%',
      background: 'rgba(126,214,188,0.45)',
      display: 'block'
    }
  })), note && /*#__PURE__*/React.createElement("span", {
    style: {
      fontFamily: 'var(--font-mono)',
      fontSize: 'var(--t-label)',
      letterSpacing: 'var(--track-label-sm)',
      textTransform: 'uppercase',
      color: 'var(--ink-quiet)',
      textAlign: 'center',
      padding: '0 12%'
    }
  }, note)), /*#__PURE__*/React.createElement("span", {
    style: {
      position: 'absolute',
      inset: 0,
      borderRadius: radius,
      boxShadow: 'var(--ring)',
      pointerEvents: 'none'
    }
  }));
}
Object.assign(__ds_scope, { Artwork });
})(); } catch (e) { __ds_ns.__errors.push({ path: "display/Artwork.jsx", error: String((e && e.message) || e) }); }

// display/SectionLabel.jsx
try { (() => {
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
/* The uppercase mono label with a rule running off to the right — the most
   repeated single idiom in the panel (93 mono labels across the designs).
   It separates without drawing a box. */

function SectionLabel({
  children,
  count,
  accent,
  rule = true,
  style,
  ...rest
}) {
  return /*#__PURE__*/React.createElement("div", _extends({
    style: {
      display: 'flex',
      alignItems: 'center',
      gap: 14,
      minWidth: 0,
      ...style
    }
  }, rest), accent && /*#__PURE__*/React.createElement("span", {
    style: {
      width: 9,
      height: 9,
      borderRadius: '50%',
      background: accent,
      flexShrink: 0,
      display: 'block'
    }
  }), /*#__PURE__*/React.createElement("span", {
    style: {
      fontFamily: 'var(--font-mono)',
      fontSize: 'var(--t-label-sm)',
      fontWeight: 'var(--w-semibold)',
      letterSpacing: 'var(--track-label)',
      textTransform: 'uppercase',
      color: accent || 'var(--ink-quiet)',
      flexShrink: 0,
      whiteSpace: 'nowrap'
    }
  }, children), rule && /*#__PURE__*/React.createElement("span", {
    style: {
      flex: 1,
      height: 1,
      background: 'var(--line)',
      display: 'block'
    }
  }), count != null && /*#__PURE__*/React.createElement("span", {
    style: {
      fontFamily: 'var(--font-mono)',
      fontSize: 'var(--t-label-sm)',
      letterSpacing: '0.1em',
      color: 'var(--ink-quiet)',
      flexShrink: 0
    }
  }, count));
}
Object.assign(__ds_scope, { SectionLabel });
})(); } catch (e) { __ds_ns.__errors.push({ path: "display/SectionLabel.jsx", error: String((e && e.message) || e) }); }

// icons/Icon.jsx
try { (() => {
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
/* Every glyph on the panel is drawn in CSS. There is no icon font and no icon
   SVG set — only the three service marks, which are real files in assets/ and
   are rendered by SourcePill, not here.
   Each glyph is built from boxes, borders and clip-paths so it inherits
   currentColor and scales with its container. */

const stroke = s => Math.max(2, Math.round(s * 0.115));
function Icon({
  name,
  size = 22,
  color = 'currentColor',
  style,
  ...rest
}) {
  const box = {
    position: 'relative',
    width: size,
    height: size,
    flexShrink: 0,
    color,
    display: 'block',
    ...style
  };
  const w = stroke(size);
  const bar = o => ({
    position: 'absolute',
    background: 'currentColor',
    borderRadius: 'var(--r-tick)',
    ...o
  });
  switch (name) {
    /* the library root button, and Home in the library header */
    case 'tiles':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: {
          ...box,
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gridTemplateRows: '1fr 1fr',
          gap: size * 0.16
        }
      }), [0, 1, 2, 3].map(i => /*#__PURE__*/React.createElement("i", {
        key: i,
        style: {
          borderRadius: 3,
          background: 'currentColor'
        }
      })));
    case 'meter':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: {
          ...box,
          display: 'flex',
          alignItems: 'flex-end',
          gap: size * 0.18,
          justifyContent: 'center'
        }
      }), [0.55, 1, 0.73, 0.36].map((h, i) => /*#__PURE__*/React.createElement("i", {
        key: i,
        style: {
          width: w,
          height: size * h,
          borderRadius: 'var(--r-tick)',
          background: 'currentColor'
        }
      })));
    case 'play':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: {
          ...box,
          width: 0,
          height: 0,
          borderLeft: `${size * 0.86}px solid currentColor`,
          borderTop: `${size * 0.54}px solid transparent`,
          borderBottom: `${size * 0.54}px solid transparent`,
          marginLeft: size * 0.16
        }
      }));
    case 'pause':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: {
          ...box,
          width: size * 0.74,
          height: size,
          background: `linear-gradient(to right, currentColor 0 34%, transparent 34% 66%, currentColor 66% 100%)`
        }
      }));
    case 'prev':
    case 'next':
      {
        const flip = name === 'prev';
        return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
          style: {
            ...box,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: size * 0.1,
            flexDirection: flip ? 'row' : 'row-reverse'
          }
        }), /*#__PURE__*/React.createElement("i", {
          style: {
            width: w,
            height: size * 0.62,
            background: 'currentColor',
            borderRadius: 2
          }
        }), /*#__PURE__*/React.createElement("i", {
          style: {
            width: 0,
            height: 0,
            borderTop: `${size * 0.31}px solid transparent`,
            borderBottom: `${size * 0.31}px solid transparent`,
            [flip ? 'borderRight' : 'borderLeft']: `${size * 0.42}px solid currentColor`
          }
        }));
      }

    /* Chevrons and the back arrow are one rotated corner, so every direction
       is the same construction. */
    case 'back':
    case 'chevron':
    case 'chevron-down':
      {
        const deg = {
          back: 45,
          chevron: 225,
          'chevron-down': 315
        }[name];
        return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
          style: {
            ...box,
            display: 'grid',
            placeItems: 'center'
          }
        }), /*#__PURE__*/React.createElement("i", {
          style: {
            width: size * 0.42,
            height: size * 0.42,
            borderLeft: `${w}px solid currentColor`,
            borderBottom: `${w}px solid currentColor`,
            transform: `rotate(${deg}deg)`,
            marginLeft: name === 'back' ? size * 0.14 : 0
          }
        }));
      }

    /* Two rails crossing, each ending in an arrowhead. */
    case 'shuffle':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: 0,
          right: 0,
          top: size * 0.14,
          height: w,
          transform: 'rotate(25deg)'
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: 0,
          right: 0,
          bottom: size * 0.14,
          height: w,
          transform: 'rotate(-25deg)'
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          right: 0,
          top: 0,
          width: size * 0.3,
          height: size * 0.3,
          borderRight: `${w}px solid currentColor`,
          borderTop: `${w}px solid currentColor`,
          transform: 'rotate(45deg)'
        }
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          right: 0,
          bottom: 0,
          width: size * 0.3,
          height: size * 0.3,
          borderRight: `${w}px solid currentColor`,
          borderBottom: `${w}px solid currentColor`,
          transform: 'rotate(-45deg)'
        }
      }));

    /* A rectangular path broken at two corners, each closed by an arrowhead.
       Drawn as a rectangle rather than a circle: a broken ring reads as a
       record dot at this size. */
    case 'repeat':
    case 'repeat-one':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: size * 0.12,
          top: size * 0.12,
          width: size * 0.58,
          height: w,
          borderRadius: 1
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: size * 0.12,
          top: size * 0.12,
          width: w,
          height: size * 0.54,
          borderRadius: 1
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          right: size * 0.12,
          bottom: size * 0.12,
          width: w,
          height: size * 0.54,
          borderRadius: 1
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          right: size * 0.12,
          bottom: size * 0.12,
          width: size * 0.58,
          height: w,
          borderRadius: 1
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          left: size * 0.67,
          top: size * 0.04,
          width: 0,
          height: 0,
          borderTop: `${size * 0.27}px solid currentColor`,
          borderLeft: `${size * 0.155}px solid transparent`,
          borderRight: `${size * 0.155}px solid transparent`
        }
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          right: size * 0.67,
          bottom: size * 0.04,
          width: 0,
          height: 0,
          borderBottom: `${size * 0.27}px solid currentColor`,
          borderLeft: `${size * 0.155}px solid transparent`,
          borderRight: `${size * 0.155}px solid transparent`
        }
      }), name === 'repeat-one' && /*#__PURE__*/React.createElement("b", {
        style: {
          position: 'absolute',
          inset: 0,
          display: 'grid',
          placeItems: 'center',
          fontFamily: 'var(--font-mono)',
          fontSize: size * 0.46,
          fontWeight: 700,
          lineHeight: 1
        }
      }, "1"));

    /* A cone plus arcs. The arc count is the level, so the icon reads as a
       speaker that is actually outputting rather than a static symbol. */
    case 'volume':
    case 'volume-muted':
      {
        const level = name === 'volume' ? rest['data-level'] ?? 3 : 0;
        return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
          style: box
        }), /*#__PURE__*/React.createElement("i", {
          style: {
            position: 'absolute',
            left: 0,
            top: size * 0.27,
            width: size * 0.2,
            height: size * 0.46,
            background: 'currentColor',
            borderRadius: 2
          }
        }), /*#__PURE__*/React.createElement("i", {
          style: {
            position: 'absolute',
            left: size * 0.16,
            top: size * 0.09,
            width: size * 0.26,
            height: size * 0.82,
            background: 'currentColor',
            clipPath: 'polygon(0 28%, 100% 0, 100% 100%, 0 72%)'
          }
        }), [0, 1, 2].map(i => i < level && /*#__PURE__*/React.createElement("i", {
          key: i,
          style: {
            position: 'absolute',
            left: size * (0.5 + i * 0.17),
            top: size * (0.32 - i * 0.12),
            width: size * 0.12,
            height: size * (0.36 + i * 0.24),
            borderRight: `${w}px solid currentColor`,
            borderRadius: '50%'
          }
        })), level === 0 && /*#__PURE__*/React.createElement("i", {
          style: bar({
            left: size * 0.48,
            top: size * 0.48,
            width: size * 0.5,
            height: w,
            transform: 'rotate(-45deg)',
            transformOrigin: 'left center'
          })
        }));
      }
    case 'queue':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), [0.16, 0.42, 0.68].map((t, i) => /*#__PURE__*/React.createElement("i", {
        key: i,
        style: bar({
          left: 0,
          top: size * t,
          width: size * (i === 2 ? 0.6 : 1),
          height: w
        })
      })));

    /* Two rails with offset knobs — settings, distinct from the tiles glyph. */
    case 'sliders':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: 0,
          right: 0,
          top: size * 0.24,
          height: w,
          background: 'currentColor',
          opacity: 0.45
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          left: size * 0.58,
          top: size * 0.14,
          width: size * 0.3,
          height: size * 0.3,
          borderRadius: '50%',
          background: 'currentColor'
        }
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: 0,
          right: 0,
          top: size * 0.66,
          height: w,
          background: 'currentColor',
          opacity: 0.45
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          left: size * 0.14,
          top: size * 0.56,
          width: size * 0.3,
          height: size * 0.3,
          borderRadius: '50%',
          background: 'currentColor'
        }
      }));
    case 'plus':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          left: 0,
          right: 0,
          top: `calc(50% - ${w / 2}px)`,
          height: w
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          top: 0,
          bottom: 0,
          left: `calc(50% - ${w / 2}px)`,
          width: w
        })
      }));
    case 'note':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }), /*#__PURE__*/React.createElement("i", {
        style: bar({
          right: size * 0.28,
          top: size * 0.08,
          width: w,
          height: size * 0.66
        })
      }), /*#__PURE__*/React.createElement("i", {
        style: {
          position: 'absolute',
          right: size * 0.1,
          top: size * 0.62,
          width: size * 0.42,
          height: size * 0.3,
          borderRadius: 'var(--r-pill)',
          background: 'currentColor'
        }
      }));

    /* A pennant with a notched foot, cut from one shape so nothing can drift. */
    case 'bookmark':
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: {
          ...box,
          height: size * 1.28,
          background: 'currentColor',
          clipPath: 'polygon(0 0, 100% 0, 100% 100%, 50% 66%, 0 100%)'
        }
      }));
    default:
      return /*#__PURE__*/React.createElement("span", _extends({}, rest, {
        style: box
      }));
  }
}
Object.assign(__ds_scope, { Icon });
})(); } catch (e) { __ds_ns.__errors.push({ path: "icons/Icon.jsx", error: String((e && e.message) || e) }); }

// collections/SettingRow.jsx
try { (() => {
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
/* One row of the settings screen. Six settable types plus a separator:
   toggle, choice, number, text, readonly, action, and group.

   The type vocabulary is the contract the settings API is built against, so
   do not add a seventh without deciding what it means server-side.

   The amber dot is DERIVED from a '?' in the row's provenance marks, never
   placed by hand — it is how an unconfirmed placeholder is spotted, and it
   must not be possible to forget one.

   Long values wrap under the label instead of squeezing it. That is a
   container query, not a media query: this row is used at 1168px on the panel
   and at ~378px on a phone, and the breakpoint belongs to the ROW's width. */

function SettingRow({
  type = 'readonly',
  label,
  note,
  value,
  marks = '',
  accent,
  danger = false,
  onTap,
  onChange,
  style,
  ...rest
}) {
  const [down, setDown] = React.useState(false);
  if (type === 'group') {
    return /*#__PURE__*/React.createElement("div", _extends({
      style: {
        display: 'flex',
        alignItems: 'center',
        gap: 14,
        padding: '22px 2px 8px',
        ...style
      }
    }, rest), /*#__PURE__*/React.createElement("span", {
      style: {
        width: 9,
        height: 9,
        borderRadius: '50%',
        flexShrink: 0,
        background: accent || 'var(--ink-quiet)',
        display: 'block'
      }
    }), /*#__PURE__*/React.createElement("span", {
      style: {
        fontFamily: 'var(--font-mono)',
        fontSize: 'var(--t-label)',
        letterSpacing: 'var(--track-label)',
        textTransform: 'uppercase',
        color: accent || 'var(--ink-quiet)',
        flexShrink: 0
      }
    }, label), /*#__PURE__*/React.createElement("span", {
      style: {
        flex: 1,
        height: 1,
        background: 'var(--line)',
        display: 'block'
      }
    }));
  }
  const pending = marks.indexOf('?') >= 0;
  const isToggle = type === 'toggle';
  const shown = isToggle ? null : value == null ? '' : String(value);
  return /*#__PURE__*/React.createElement("div", _extends({
    "data-srow": true,
    onClick: isToggle ? undefined : onTap,
    onPointerDown: () => !isToggle && setDown(true),
    onPointerUp: () => setDown(false),
    onPointerLeave: () => setDown(false),
    style: {
      containerType: 'inline-size',
      containerName: 'srow',
      boxSizing: 'border-box',
      borderRadius: 'var(--r-lg)',
      padding: '14px 20px',
      background: down ? 'var(--fill-press)' : 'var(--fill-card)',
      border: `1px solid ${danger ? 'rgba(224,167,88,0.3)' : 'var(--line)'}`,
      transition: `background var(--dur-press) var(--ease)`,
      WebkitTapHighlightColor: 'transparent',
      ...style
    }
  }, rest), /*#__PURE__*/React.createElement("div", {
    "data-sbody": true,
    style: {
      display: 'flex',
      alignItems: 'center',
      gap: 18,
      minWidth: 0,
      minHeight: 50
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      flex: 1,
      minWidth: 0
    }
  }, /*#__PURE__*/React.createElement("div", {
    style: {
      display: 'flex',
      alignItems: 'center',
      gap: 9
    }
  }, /*#__PURE__*/React.createElement("span", {
    style: {
      fontSize: 'var(--t-body-sm)',
      fontWeight: 'var(--w-semibold)',
      color: danger ? 'var(--accent-warn)' : 'var(--ink)'
    }
  }, label), pending && /*#__PURE__*/React.createElement("span", {
    style: {
      width: 8,
      height: 8,
      borderRadius: '50%',
      background: 'var(--accent-warn)',
      flexShrink: 0,
      display: 'block'
    }
  })), note && /*#__PURE__*/React.createElement("div", {
    style: {
      fontSize: 'var(--t-note)',
      lineHeight: 'var(--lh-body)',
      color: 'var(--ink-quiet)',
      marginTop: 5,
      textWrap: 'pretty'
    }
  }, note)), shown && /*#__PURE__*/React.createElement("div", {
    "data-svalue": true,
    style: {
      fontFamily: 'var(--font-mono)',
      fontSize: 'var(--t-mono)',
      lineHeight: 'var(--lh-body)',
      flexShrink: 0,
      maxWidth: '100%',
      textAlign: 'right',
      wordBreak: 'break-all',
      color: pending ? 'var(--accent-warn)' : 'var(--ink-muted)'
    }
  }, shown), isToggle ? /*#__PURE__*/React.createElement(__ds_scope.Toggle, {
    checked: !!value,
    onChange: onChange,
    label: label
  }) : /*#__PURE__*/React.createElement(__ds_scope.Icon, {
    name: "chevron",
    size: 14,
    color: "rgba(233,238,242,0.42)"
  })));
}
Object.assign(__ds_scope, { SettingRow });
})(); } catch (e) { __ds_ns.__errors.push({ path: "collections/SettingRow.jsx", error: String((e && e.message) || e) }); }

