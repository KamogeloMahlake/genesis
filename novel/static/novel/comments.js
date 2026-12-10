function Form({ onSubmit, buttonText, onChange, value }) {
  return (
    <form onSubmit={onSubmit} className="border-bottom p-3">
      <textarea className="form-control" rows="2" onChange={onChange} value={value}></textarea>
      <button type="submit" className="btn btn-primary d-flex mt-2 btn-sm">{buttonText}</button>
    </form>
  )
}

function AddNewComment({ handleTextChange, handleSubmit, value }) {
  return (
    <div>
      <h2>Add a comment</h2>
      <Form
        value={value}
        onChange={handleTextChange}
        onSubmit={handleSubmit}
        buttonText="Post comment" />
    </div>
  )
}

function CommentText({ comment }) {
  const html = comment.split('\n').map((line, index) => (
    <p key={index}>{line}</p>
  ));
  return (
    <div style={{ marginLeft: "2.1875rem" }}>
      {html}
    </div>
  );
}
// POST a JSON body and return the parsed answer. Throws with the server's
// message so callers can show why something failed (for example "log in first").
function sendJson(url, body) {
  return csrfFetch(url, { method: 'POST', body: JSON.stringify(body || {}) })
    .then(r => r.json().catch(() => ({})).then(d => {
      if (!r.ok) throw new Error(d.error || 'Something went wrong');
      return d;
    }));
}

function Comment({ userName, image, comment, date, loggedIn, likesCount, liked, id, disliked, dislikesCount, load, replies }) {
  const [s, setS] = React.useState({
    showForm: false,
    text: "",
    showReplies: false
  });

  // The old code checked `user`, which was really comment.isAuthor, so only
  // the author of a comment could like it. `loggedIn` is the real login state.
  const react = (kind) => (e) => {
    e.preventDefault();
    if (!loggedIn) { alert('Log in to react to comments'); return; }
    sendJson(`/${kind}/${id}`).then(load).catch(err => alert(err.message));
  };
  const handleLike = react('like');
  const handleDislike = react('dislike');

  const submitReply = (e) => {
    e.preventDefault();
    if (!loggedIn) { alert('Log in to reply'); return; }
    if (s.text.trim().length === 0) return;
    sendJson(`/reply/${id}`, { text: s.text })
      .then(() => {
        setS({ ...s, text: '', showForm: false, showReplies: true });
        load();
      })
      .catch(err => alert(err.message));
  }
  const showRepliesForm = e => {
    setS({ ...s, showForm: !s.showForm });
  }

  return (
    <div className="list-group-item list-group-item-action">
      <div className="d-flex w-100 justify-content-between">
        <div>
          <a href={`/profile/${encodeURIComponent(userName)}`} style={{ display: 'flex' }}>
            <img src={image} style={{ display: "inline-block", width: "2.1875rem", height: "2.1875rem", borderRadius: "50%", aspectRatio: "1", objectFit: "cover" }} />
            <p><strong>{userName}</strong> ⋅ <small>{date}</small></p>
          </a>
        </div>
        <div className="d-flex mb-2" style={{ textAlign: 'right' }}>
          <span>
            <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={handleLike}>
              <i className={liked ? "fa fa-thumbs-up" : "far fa-thumbs-up"} aria-hidden="true"></i>
            </button>{likesCount}
          </span> ⋅
          <span>
            <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={handleDislike}>
              <i className={disliked ? "fa fa-thumbs-down" : "far fa-thumbs-down"} aria-hidden="true"></i>
            </button>{dislikesCount}
          </span>
        </div>

      </div>
      <CommentText comment={comment} />

      {replies.length > 0 && s.showReplies
        ?
        <ul className="list-unstyled">
          {replies.map(reply => (
            <Comment
              userName={reply.user}
              comment={reply.comment}
              date={reply.date}
              loggedIn={loggedIn}
              likesCount={reply.likesCount}
              liked={reply.liked}
              id={reply.id}
              dislikesCount={reply.dislikesCount}
              disliked={reply.disliked}
              load={load}
              replies={reply.replies}
              key={reply.id}
              image={reply.image}
            />
          ))}
          <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={() => setS({ ...s, showReplies: false })}>Hide Replies</button>

        </ul>

        :
        replies.length > 0 &&
        <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={() => setS({ ...s, showReplies: true })}>Show Replies({replies.length})</button>
      }

      {s.showForm ?
        <>
          <textarea
            className="form-control"
            rows="2"
            value={s.text}
            onChange={e => setS({ ...s, text: e.target.value })}>
          </textarea>
          <button className="btn btn-primary d-flex mt-2 btn-sm" onClick={submitReply}>Submit Reply</button>
          <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={showRepliesForm}>Close</button>

        </>
        :
        <button className="btn btn-link text-decoration-none p-0 btn-sm" onClick={showRepliesForm}>Reply</button>
      }

    </div>
  );
}

function CommentsList({ comments, load, loggedIn }) {
  return (
    <div className="list-group" id="comments-view" style={{ margin: '2rem' }} >
      {comments.map(comment => (
        <Comment
          userName={comment.user}
          date={comment.date}
          comment={comment.comment}
          id={comment.id}
          loggedIn={loggedIn}
          likesCount={comment.likesCount}
          liked={comment.liked}
          dislikesCount={comment.dislikesCount}
          disliked={comment.disliked}
          load={load}
          replies={comment.replies}
          key={comment.id}
          image={comment.image}
        />
      ))}
    </div>
  );
}

function App() {
  const [state, setState] = React.useState({
    user: null,
    comments: [],
    currentPage: 1,
    numOfPages: [],
    page: document.getElementById('page').name,
    id: document.getElementById('page').value,
    text: ""
  });

  const handleTextChange = e => {
    setState({
      ...state,
      text: e.target.value
    })
  };

  const handleSubmit = e => {
    e.preventDefault();
    if (state.text.trim().length === 0) return;
    sendJson(`/compose/${state.page}`, { text: state.text, id: state.id })
      .then(() => loadComments(1))
      .catch(err => alert(err.message));
  };

  const loadComments = (page_nr = state.currentPage) => {
    fetch(`/comments/${state.page}/${state.id}/${page_nr}`)
      .then(r => r.json())
      .then(d => {
        setState({
          ...state,
          comments: d.comments,
          numOfPages: d.num,
          currentPage: d.current,
          user: d.user,
          text: '',
        });
      })
      .catch(() => {});
  };
  React.useEffect(() => loadComments(), []);

  return (
    <div style={{ marginTop: '2rem', padding: '1rem' }}>
      <AddNewComment
        handleSubmit={handleSubmit}
        handleTextChange={handleTextChange}
        value={state.text} />

      <CommentsList comments={state.comments} load={() => loadComments()} loggedIn={state.user} />
      {state.numOfPages.length > 1 && <nav aria-label="...">
        <ul className="pagination justify-content-center">
          {state.numOfPages.map(p => (
            <li
              key={p}
              className={p === state.currentPage ? 'page-item active disabled' : 'page-item'}
              style={{ cursor: 'pointer' }}
              onClick={() => {
                loadComments(p);
              }}>
              <span className="page-link">{p}</span>
            </li>
          ))}
        </ul>
      </nav>}
    </div>
  );
}
const root = ReactDOM.createRoot(document.getElementById('comments'))
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>);

